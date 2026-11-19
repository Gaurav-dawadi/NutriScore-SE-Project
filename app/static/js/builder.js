import {$, api, esc, needDiner, needLogin, notice, post, selectedPlanDate, state} from './core.js?v=20261119-10';
import {card} from './meal-card.js?v=20261119-10';
import {loadPlan} from './plan.js?v=20261119-10';

export async function loadIngredients() {
  const data = await api('/api/ingredients');
  state.ingredients = data.ingredients;
  $('#ingredient-select').innerHTML = state.ingredients.map(item =>
    '<option value="' + item.id + '">' + esc(item.name) + ' (' + esc(item.category) + ')</option>'
  ).join('');
}

function drawIngredients() {
  $('#ingredient-list').innerHTML = state.picked.map((item, index) =>
    '<li>' + esc(item.name) + ' — ' + item.grams + ' g <button class="secondary remove" data-i="' +
    index + '">Remove</button></li>'
  ).join('');
}

async function calculate() {
  if (!state.picked.length) throw new Error('Add at least one ingredient first.');
  const data = await api('/api/calculate', post({
    ingredients: state.picked.map(item => ({ingredient_id: item.ingredient_id, grams: item.grams})),
    servings: Number($('#servings').value || 1)
  }));
  $('#meal-result').innerHTML = '<div class="result">' + card(data, 'Meal estimate') + '</div>';
  return data;
}

export function initBuilder() {
  $('#recipe-image').addEventListener('change', event => {
    const file = event.currentTarget.files[0];
    const preview = $('#recipe-image-preview');
    if (!file) { preview.removeAttribute('src'); preview.classList.add('hidden'); return; }
    if (file.size > 2 * 1024 * 1024) {
      event.currentTarget.value = '';
      preview.removeAttribute('src'); preview.classList.add('hidden');
      return notice('Food images must be 2 MB or smaller.');
    }
    preview.src = URL.createObjectURL(file);
    preview.classList.remove('hidden');
  });
  $('#add-ingredient').addEventListener('click', () => {
    const item = state.ingredients.find(ingredient => ingredient.id === Number($('#ingredient-select').value));
    const grams = Number($('#ingredient-grams').value);
    if (!item || grams <= 0) return notice('Enter a positive amount.');
    state.picked.push({ingredient_id: item.id, name: item.name, grams});
    drawIngredients();
  });

  $('#ingredient-list').addEventListener('click', event => {
    const button = event.target.closest('.remove');
    if (!button) return;
    state.picked.splice(Number(button.dataset.i), 1);
    drawIngredients();
  });

  $('#calculate').addEventListener('click', async () => {
    try { await calculate(); } catch (error) { notice(error.message); }
  });

  $('#log-home').addEventListener('click', async () => {
    if (!needDiner()) return;
    try {
      await calculate();
      const title = $('#meal-title').value.trim();
      if (!title) return notice('Enter a meal name.');
      await api('/api/logged-meals', post({
        source_type: 'home-cooked', meal_type: $('#meal-type').value, title,
        servings: Number($('#servings').value || 1),
        ingredients: state.picked.map(item => ({ingredient_id: item.ingredient_id, grams: item.grams})),
        planned_for: selectedPlanDate(), consumed_servings: Number($('#planned-servings').value || 1),
        repeat_daily: $('#repeat-daily').checked
      }));
      notice('Meal added to the daily plan.');
      await loadPlan();
    } catch (error) { notice(error.message); }
  });

  $('#save-recipe').addEventListener('click', async () => {
    if (!needLogin()) return;
    const title = $('#meal-title').value.trim();
    if (!title) return notice('Enter a recipe name.');
    try {
      const body = {
        name: title, description: $('#meal-description').value.trim(),
        is_public: $('#share-recipe-public').checked,
        servings: Number($('#servings').value || 1),
        ingredients: state.picked.map(item => ({ingredient_id: item.ingredient_id, grams: item.grams}))
      };
      const imageFile = $('#recipe-image').files[0];
      if (imageFile) {
        if (imageFile.size > 2 * 1024 * 1024) throw new Error('Food images must be 2 MB or smaller.');
        body.image_data = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(reader.result);
          reader.onerror = () => reject(new Error('Could not read the selected food image.'));
          reader.readAsDataURL(imageFile);
        });
      }
      await api('/api/recipes', post(body));
      $('#recipe-image').value = '';
      $('#recipe-image-preview').removeAttribute('src');
      $('#recipe-image-preview').classList.add('hidden');
      notice(body.is_public ? 'Recipe saved and shared in Homemade meals.' : 'Recipe saved privately.');
    } catch (error) { notice(error.message); }
  });
}
