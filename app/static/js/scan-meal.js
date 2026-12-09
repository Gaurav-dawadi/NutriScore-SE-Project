import {$, api, esc, needDiner, notice, post, selectedPlanDate, state} from './core.js?v=20261208-7';
import {card} from './meal-card.js?v=20261208-7';

let lastAnalysis = null;
let photoUrl = null;

function normalizeIngredientName(value) {
  return String(value || '').toLowerCase()
    .replace(/\bmashed\b/g, 'mash')
    .replace(/\bmashes\b/g, 'mash')
    .replace(/\bpotatoes\b/g, 'potato')
    .replace(/\btomatoes\b/g, 'tomato')
    .replace(/\b(breasts|cooked|steamed|grilled|boiled|roasted)\b/g, ' ')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim()
    .replace(/\s+/g, ' ');
}

function suggestedIngredientId(item) {
  const currentId = Number(item.ingredient_id);
  if (currentId && state.ingredients.some(ingredient => ingredient.id === currentId)) return currentId;
  const labels = [item.catalog_ingredient, item.name].filter(Boolean).map(normalizeIngredientName);
  for (const label of labels) {
    const exact = state.ingredients.find(ingredient => normalizeIngredientName(ingredient.name) === label);
    if (exact) return exact.id;
  }
  let best = null;
  for (const label of labels) {
    const words = new Set(label.split(' ').filter(Boolean));
    if (words.size < 2) continue;
    for (const ingredient of state.ingredients) {
      const candidate = new Set(normalizeIngredientName(ingredient.name).split(' ').filter(Boolean));
      const score = [...words].filter(word => candidate.has(word)).length / Math.max(words.size, candidate.size);
      if (score >= 0.67 && (!best || score > best.score)) best = {id: ingredient.id, score};
    }
  }
  return best?.id || '';
}

function catalogMatch(name) {
  const typed = name.trim().toLowerCase();
  return state.ingredients.find(item => item.name.toLowerCase() === typed);
}

function refreshCatalogList() {
  let list = $('#scan-catalog');
  if (!list) {
    list = document.createElement('datalist');
    list.id = 'scan-catalog';
    document.body.append(list);
  }
  list.innerHTML = state.ingredients.map(item => '<option value="' + esc(item.name) + '"></option>').join('');
}

function addFoodRow(item = {}) {
  refreshCatalogList();
  const selectedId = suggestedIngredientId(item);
  const matched = state.ingredients.find(ingredient => ingredient.id === selectedId);
  const row = document.createElement('div');
  row.className = 'scan-food-row';
  row.innerHTML = '<div class="scan-food-label"><b>' + esc(item.name || 'Food item') + '</b><span class="muted">Photo guess · ' +
    esc(item.confidence || 'review') + ' confidence</span></div><label>Ingredient (select or type)<input class="scan-name" list="scan-catalog" maxlength="100" autocomplete="off" value="' +
    esc(matched?.name || item.name || '') + '" placeholder="Select or type an ingredient"></label><label>Amount (g)<input class="scan-grams" type="number" min="1" max="10000" step="1" value="' +
    Number(item.estimated_grams || 100) + '"></label><button class="secondary remove-scan-item" type="button" aria-label="Remove food item">Remove</button>';
  const input = row.querySelector('.scan-name');
  // Empty the box while choosing so the whole list shows; restore it if nothing is picked.
  let previous = '';
  input.addEventListener('focus', () => { previous = input.value; input.value = ''; input.placeholder = previous || 'Select or type an ingredient'; });
  input.addEventListener('blur', () => { if (!input.value.trim()) input.value = previous; });
  $('#scan-items').append(row);
}

function reviewedIngredients() {
  const combined = new Map();
  const rows = [...document.querySelectorAll('.scan-food-row')];
  if (!rows.length) throw new Error('Add at least one food item.');
  for (const row of rows) {
    const name = row.querySelector('.scan-name').value.trim();
    const grams = Number(row.querySelector('.scan-grams').value);
    if (!name) throw new Error('Select or type a name for every food item.');
    if (!grams || grams < 1 || grams > 10000) throw new Error('Enter a positive amount (up to 10,000 g) for every food item.');
    const match = catalogMatch(name);
    const key = match ? match.id : name.toLowerCase();
    const entry = combined.get(key) || (match ? {ingredient_id: match.id, grams: 0} : {name, grams: 0});
    entry.grams += grams;
    combined.set(key, entry);
  }
  return [...combined.values()];
}

export function initMealScanner() {
  $('#scan-photo').addEventListener('change', event => {
    const file = event.currentTarget.files[0];
    $('#scan-review').classList.add('hidden');
    $('#scan-result').innerHTML = '';
    $('#log-scan').classList.add('hidden');
    lastAnalysis = null;
    if (photoUrl) URL.revokeObjectURL(photoUrl);
    if (!file) {
      $('#scan-photo-preview').removeAttribute('src');
      $('#scan-photo-preview').classList.add('hidden');
      return;
    }
    if (file.size > 2 * 1024 * 1024) {
      event.currentTarget.value = '';
      $('#scan-photo-preview').classList.add('hidden');
      return notice('Meal photos must be 2 MB or smaller.');
    }
    photoUrl = URL.createObjectURL(file);
    $('#scan-photo-preview').src = photoUrl;
    $('#scan-photo-preview').classList.remove('hidden');
  });

  $('#analyze-meal').addEventListener('click', async () => {
    if (!needDiner()) return;
    const file = $('#scan-photo').files[0];
    if (!file) return notice('Take a photo or choose an image first.');
    const button = $('#analyze-meal');
    button.disabled = true;
    button.textContent = 'Analyzing photo…';
    try {
      const form = new FormData();
      form.append('file', file);
      const response = await api('/api/scan-meal', {method: 'POST', body: form});
      lastAnalysis = response;
      if (!response.meal_detected || !response.items.length) {
        $('#scan-review').classList.add('hidden');
        throw new Error('No meal could be identified in this photo. Try a clearer photo or build the meal manually.');
      }
      $('#scan-meal-name').value = response.meal_name || 'Scanned meal';
      $('#scan-note').textContent = response.note || 'Portions are visual estimates. Please correct them before calculating.';
      $('#scan-items').innerHTML = '';
      response.items.forEach(item => addFoodRow(item));
      $('#scan-result').innerHTML = '';
      $('#log-scan').classList.add('hidden');
      $('#scan-review').classList.remove('hidden');
    } catch (error) { notice(error.message); }
    finally {
      button.disabled = false;
      button.textContent = 'Identify foods in photo';
    }
  });

  $('#add-scan-item').addEventListener('click', () => addFoodRow());
  $('#scan-items').addEventListener('click', event => {
    const remove = event.target.closest('.remove-scan-item');
    if (remove) remove.closest('.scan-food-row').remove();
  });
  $('#calculate-scan').addEventListener('click', async () => {
    try {
      const ingredients = reviewedIngredients();
      const servings = Number($('#scan-servings').value || 1);
      if (!Number.isInteger(servings) || servings < 1 || servings > 50) throw new Error('Servings must be between 1 and 50.');
      const result = await api('/api/calculate', post({ingredients, servings}));
      const title = $('#scan-meal-name').value.trim() || 'Scanned meal';
      $('#scan-result').innerHTML = '<div class="result">' + card(result, title, 'Photo-assisted estimate') +
        (result.uncounted?.length ? '<p class="scan-estimate-note"><b>Not counted in nutrition or score (not in catalog):</b> ' + esc(result.uncounted.join(', ')) + '</p>' : '') +
        '<p class="scan-estimate-note">Nutrition is calculated from the selected ingredient records and your confirmed weights. The photo guesses may be inaccurate.</p></div>';
      $('#log-scan').classList.remove('hidden');
    } catch (error) { notice(error.message); }
  });

  $('#log-scan').addEventListener('click', async () => {
    if (!needDiner()) return;
    try {
      const ingredients = reviewedIngredients();
      await api('/api/logged-meals', post({
        source_type: 'home-cooked',
        meal_type: $('#scan-meal-type').value,
        title: $('#scan-meal-name').value.trim() || lastAnalysis?.meal_name || 'Scanned meal',
        servings: Number($('#scan-servings').value || 1),
        ingredients,
        planned_for: selectedPlanDate(),
        consumed_servings: Number($('#planned-servings').value || 1),
        repeat_daily: $('#repeat-daily').checked
      }));
      notice('Scanned meal added to your daily plan.');
      $('#log-scan').classList.add('hidden');
    } catch (error) { notice(error.message); }
  });
}
