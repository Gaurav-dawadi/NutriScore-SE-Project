import {$, api, esc, needDiner, notice, post, selectedPlanDate, state} from './core.js?v=20261119-10';
import {card} from './meal-card.js?v=20261119-10';

let lastAnalysis = null;
let photoUrl = null;

function ingredientOptions(selectedId = '') {
  return '<option value="">Choose a catalog ingredient</option>' + state.ingredients.map(item =>
    '<option value="' + item.id + '"' + (String(item.id) === String(selectedId) ? ' selected' : '') + '>' +
    esc(item.name) + '</option>'
  ).join('');
}

function addFoodRow(item = {}) {
  const row = document.createElement('div');
  row.className = 'scan-food-row';
  row.innerHTML = '<div class="scan-food-label"><b>' + esc(item.name || 'Food item') + '</b><span class="muted">Photo guess · ' +
    esc(item.confidence || 'review') + ' confidence</span></div><label>Match to ingredient<select class="scan-ingredient">' +
    ingredientOptions(item.ingredient_id || '') + '</select></label><label>Amount (g)<input class="scan-grams" type="number" min="1" max="10000" step="1" value="' +
    Number(item.estimated_grams || 100) + '"></label><button class="secondary remove-scan-item" type="button" aria-label="Remove food item">Remove</button>';
  $('#scan-items').append(row);
}

function reviewedIngredients() {
  const entries = [...document.querySelectorAll('.scan-food-row')].map(row => ({
    ingredient_id: Number(row.querySelector('.scan-ingredient').value),
    grams: Number(row.querySelector('.scan-grams').value)
  }));
  if (!entries.length) throw new Error('Add at least one food item.');
  if (entries.some(item => !item.ingredient_id || item.grams <= 0)) {
    throw new Error('Choose a catalog ingredient and a positive amount for every food item.');
  }
  const combined = new Map();
  entries.forEach(item => {
    const current = combined.get(item.ingredient_id) || 0;
    combined.set(item.ingredient_id, current + item.grams);
  });
  return [...combined.entries()].map(([ingredient_id, grams]) => ({ingredient_id, grams}));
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
