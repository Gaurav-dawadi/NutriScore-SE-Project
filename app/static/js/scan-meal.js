import {$, api, esc, needDiner, notice, post, selectedPlanDate, state} from './core.js?v=20261208-5';
import {card} from './meal-card.js?v=20261208-5';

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

function ingredientOptions(selectedId = '') {
  return '<option value="">Choose a catalog ingredient</option>' + state.ingredients.map(item =>
    '<option value="' + item.id + '"' + (String(item.id) === String(selectedId) ? ' selected' : '') + '>' +
    esc(item.name) + '</option>'
  ).join('');
}

function addFoodRow(item = {}) {
  const selectedId = suggestedIngredientId(item);
  const row = document.createElement('div');
  row.className = 'scan-food-row';
  const name = item.catalog_ingredient || item.name || '';
  row.innerHTML = '<div class="scan-food-label"><b>' + esc(item.name || 'Food item') + '</b><span class="muted">Photo guess · ' +
    esc(item.confidence || 'review') + ' confidence</span></div><label>Detected ingredient (editable)<input class="scan-name" maxlength="100" value="' +
    esc(name) + '" placeholder="Type ingredient name"></label><label>Match to ingredient<select class="scan-ingredient">' +
    ingredientOptions(selectedId) + '</select></label><label>Amount (g)<input class="scan-grams" type="number" min="1" max="10000" step="1" value="' +
    Number(item.estimated_grams || 100) + '"></label><button class="secondary remove-scan-item" type="button" aria-label="Remove food item">Remove</button>' +
    '<div class="scan-custom-nutrition' + (selectedId ? ' hidden' : '') + '"><p class="muted">Not in the catalog? Keep or edit the ingredient name above and enter nutrition per 100 g from its label. We do not guess missing nutrition values.</p>' +
    '<label>Calories<input data-nutrient="calories" type="number" min="0" step="0.01" placeholder="kcal"></label>' +
    '<label>Protein<input data-nutrient="protein_g" type="number" min="0" step="0.01" placeholder="g"></label>' +
    '<label>Carbohydrates<input data-nutrient="carbohydrates_g" type="number" min="0" step="0.01" placeholder="g"></label>' +
    '<label>Fat<input data-nutrient="fat_g" type="number" min="0" step="0.01" placeholder="g"></label>' +
    '<label>Sugar<input data-nutrient="sugar_g" type="number" min="0" step="0.01" placeholder="g"></label>' +
    '<label>Sodium<input data-nutrient="sodium_mg" type="number" min="0" step="0.01" placeholder="mg"></label></div>';
  $('#scan-items').append(row);
}

function reviewedIngredients() {
  const entries = [...document.querySelectorAll('.scan-food-row')].map(row => {
    const ingredientId = Number(row.querySelector('.scan-ingredient').value);
    const grams = Number(row.querySelector('.scan-grams').value);
    if (ingredientId) return {ingredient_id: ingredientId, grams};
    const name = row.querySelector('.scan-name').value.trim();
    const nutrition_per_100g = {};
    row.querySelectorAll('[data-nutrient]').forEach(input => {
      nutrition_per_100g[input.dataset.nutrient] = input.value;
    });
    return {name, grams, nutrition_per_100g};
  });
  if (!entries.length) throw new Error('Add at least one food item.');
  if (entries.some(item => !item.grams || item.grams < 1 || item.grams > 10000)) throw new Error('Enter a positive amount (up to 10,000 g) for every food item.');
  for (const item of entries) {
    if (item.ingredient_id) continue;
    if (!item.name) throw new Error('Type a name for each ingredient that is not in the catalog.');
    if (Object.values(item.nutrition_per_100g).some(value => value === '')) {
      throw new Error('Choose a catalog item or enter all six nutrition values per 100 g for each custom ingredient.');
    }
  }
  const combined = new Map();
  entries.forEach(item => {
    if (!item.ingredient_id) return;
    const current = combined.get(item.ingredient_id) || 0;
    combined.set(item.ingredient_id, current + item.grams);
  });
  const catalogEntries = [...combined.entries()].map(([ingredient_id, grams]) => ({ingredient_id, grams}));
  return [...catalogEntries, ...entries.filter(item => !item.ingredient_id)];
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
  $('#scan-items').addEventListener('change', event => {
    const select = event.target.closest('.scan-ingredient');
    if (!select) return;
    const row = select.closest('.scan-food-row');
    const customNutrition = row.querySelector('.scan-custom-nutrition');
    if (select.value) {
      customNutrition.classList.add('hidden');
      row.querySelector('.scan-name').value = select.options[select.selectedIndex].textContent;
    } else {
      customNutrition.classList.remove('hidden');
    }
  });
  $('#scan-items').addEventListener('input', event => {
    const nameInput = event.target.closest('.scan-name');
    if (!nameInput) return;
    const row = nameInput.closest('.scan-food-row');
    const select = row.querySelector('.scan-ingredient');
    const selectedName = select.selectedOptions[0]?.textContent?.trim() || '';
    if (select.value && nameInput.value.trim().toLowerCase() !== selectedName.toLowerCase()) {
      select.value = '';
      row.querySelector('.scan-custom-nutrition').classList.remove('hidden');
    }
  });

  $('#calculate-scan').addEventListener('click', async () => {
    try {
      const ingredients = reviewedIngredients();
      const servings = Number($('#scan-servings').value || 1);
      if (!Number.isInteger(servings) || servings < 1 || servings > 50) throw new Error('Servings must be between 1 and 50.');
      const result = await api('/api/calculate', post({ingredients, servings}));
      const title = $('#scan-meal-name').value.trim() || 'Scanned meal';
      $('#scan-result').innerHTML = '<div class="result">' + card(result, title, 'Photo-assisted estimate') +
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
