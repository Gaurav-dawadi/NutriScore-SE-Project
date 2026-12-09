import {esc, fields, state} from './core.js?v=20261208-5';

function nutrientTiles(nutrition = {}) {
  return Object.keys(fields).map(key => '<span>' + fields[key] + '<br><b>' +
    Number(nutrition[key] || 0).toFixed(key === 'calories' || key === 'sodium_mg' ? 0 : 1) +
    '</b></span>').join('');
}

function photoSlot(item, altName) {
  return item.image_url
    ? '<div class="card-photo-slot"><img class="menu-photo" src="' + esc(item.image_url) + '" alt="' +
      (item.image_illustrative ? 'Representative food photo for ' : 'Photo of ') + esc(altName) + '" loading="lazy"></div>'
    : '<div class="card-photo-slot card-photo-empty" aria-label="Food photo not provided">Food photo not provided</div>';
}

function ingredientNames(value) {
  if (!value) return '';
  if (Array.isArray(value)) {
    return value.map(ingredient => {
      if (typeof ingredient === 'string') return ingredient;
      if (!ingredient || typeof ingredient !== 'object') return '';
      if (typeof ingredient.name === 'string') return ingredient.name;
      if (typeof ingredient.ingredient_name === 'string') return ingredient.ingredient_name;
      if (typeof ingredient.label === 'string') return ingredient.label;
      if (ingredient.ingredient && typeof ingredient.ingredient === 'object') {
        return ingredientNames([ingredient.ingredient]);
      }
      return '';
    }).filter(Boolean).join(', ');
  }
  if (typeof value === 'string') return value;
  return '';
}

export function card(item, title, subtitle) {
  const nutrition = item.nutrition?.per_serving || item.nutrition || item;
  const rating = item.rating || item;
  const isPartner = state.me?.role === 'partner';
  const status = isPartner && item.status
    ? '<div class="status-pill status-' + esc(item.status) + '">' + esc(item.status) + '</div>' : '';
  const planButton = item.id && state.me?.role === 'diner'
    ? '<button class="log-restaurant" data-id="' + esc(item.id) + '" data-name="' + esc(item.name) + '">Add to daily plan</button>' : '';
  const reasons = (rating.factors || []).concat(rating.warnings || []).map(esc).join('<br>');
  const photo = item.image_url ? photoSlot(item, item.name || title || 'food') : '';
  const ingredients = typeof item.ingredients_text === 'string' && item.ingredients_text.trim()
    ? item.ingredients_text : ingredientNames(item.ingredients);
  const ingredientText = ingredients ? '<p class="ingredients"><b>Ingredients:</b> ' + esc(ingredients) + '</p>' : '';
  const mealLink = item.id
    ? ' meal-card" data-meal-id="' + esc(item.id) + '" role="link" tabindex="0" aria-label="View details for ' +
      esc(title || item.name) + ' at ' + esc(subtitle || item.restaurant_name || 'restaurant') + '"'
    : '"';
  return '<article class="card' + mealLink + '>' + photo +
    '<div class="card-heading"><div class="card-heading-copy"><h3>' + esc(title || item.name || 'Meal estimate') +
    '</h3><div class="muted">' + esc(subtitle || item.restaurant_name || 'Home-cooked meal') + ' · Estimate</div></div>' +
    '<b class="grade">' + esc(rating.grade || '—') + '</b></div>' + status +
    '<p class="score">Score: <b>' + esc(rating.score || '—') + '/10</b></p>' +
    '<div class="nutrients">' + nutrientTiles(nutrition) + '</div>' + ingredientText +
    '<div class="factors">' + (reasons || 'Based on recorded nutrition values.') + '</div>' + planButton + '</article>';
}

export function mealSummaryCard(item, {href = '', subtitle = ''} = {}) {
  const rating = item.rating || item;
  const name = item.name || 'Meal';
  const source = subtitle || item.restaurant_name || item.author?.name || 'Homemade meal';
  const status = state.me?.role === 'partner' && item.status
    ? '<div class="status-pill status-' + esc(item.status) + '">' + esc(item.status) + '</div>' : '';
  const tag = href ? 'a' : 'article';
  const target = href ? ' href="' + esc(href) + '"' :
    ' data-meal-id="' + esc(item.id) + '" role="link" tabindex="0" aria-label="View details for ' + esc(name) + ' at ' + esc(source) + '"';
  return '<' + tag + ' class="card meal-card meal-summary-card"' + target + '>' + photoSlot(item, name) +
    '<div class="card-heading"><div class="card-heading-copy"><h3>' + esc(name) + '</h3><div class="muted">' +
    esc(source) + ' · Estimate</div></div><b class="grade">' + esc(rating.grade || '—') + '</b></div>' + status +
    '<p class="score">Score: <b>' + esc(rating.score || '—') + '/10</b></p></' + tag + '>';
}

export function dailyMealCard(meal, {title, subtitle, statusLabel = '', actions = ''} = {}) {
  const nutrition = meal.nutrition?.per_serving || meal.nutrition || {};
  const rating = meal.rating || meal;
  const status = statusLabel
    ? '<div class="status-pill status-' + esc(meal.status || 'planned') + '">' + esc(statusLabel) + '</div>' : '';
  const photo = meal.image_url ? photoSlot(meal, title || meal.title || 'meal') : '';
  return '<article class="card daily-meal-card">' + photo +
    '<div class="card-heading"><div class="card-heading-copy"><h3>' + esc(title || meal.title || 'Meal') +
    '</h3><div class="muted">' + esc(subtitle || meal.source_type || 'Meal') + '</div></div>' +
    '<b class="grade">' + esc(rating.grade || '—') + '</b></div>' + status +
    '<p class="score">Score: <b>' + esc(rating.score || '—') + '/10</b></p>' +
    '<div class="nutrients">' + nutrientTiles(nutrition) + '</div>' +
    '<div class="factors">Based on recorded nutrition values.</div>' +
    (actions ? '<div class="plan-actions">' + actions + '</div>' : '') + '</article>';
}
